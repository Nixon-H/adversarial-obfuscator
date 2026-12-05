#include "simd_vm.h"
#include <string.h>
#include <stdlib.h>

#if defined(__x86_64__) || defined(_M_X64)
#include <cpuid.h>
#endif

#if defined(__SSE4_1__) || defined(__SSE4_2__)
#include <smmintrin.h>
#endif

static int g_simd_available = -1;

int simd_available(void) {
    if (g_simd_available >= 0) return g_simd_available;
    g_simd_available = 0;
#if defined(__x86_64__) || defined(_M_X64)
    unsigned int eax, ebx, ecx, edx;
    if (__get_cpuid(1, &eax, &ebx, &ecx, &edx)) {
        if (ecx & (1 << 19)) {
            g_simd_available = 1;
        }
    }
#elif defined(__aarch64__) || defined(_M_ARM64)
    g_simd_available = 1;
#endif
    return g_simd_available;
}

/* Memory lives immediately after regs[] in SimdVmState, at offset 128, but the
 * handlers receive only the regs pointer. They used to index `mem[addr + 4096]`
 * from regs, which started 3968 bytes INTO memory and ended 3968 bytes past it --
 * straight through pc, halted and the handlers[] function-pointer table. Writes
 * there let payload data reach the opcode dispatch table.
 *
 * The offset is derived and asserted rather than hardcoded, so reordering the
 * struct breaks the build instead of the VM.
 */
/* Longest operand run any handler reads: 4 (jmp) -- see handler_jmp. */
#define SIMD_VM_MAX_OPERAND_BYTES 4

#define SIMD_VM_MEM_OFFSET (sizeof(uint64_t) * SIMD_VM_NUM_REGS)
#define SIMD_VM_MEM_BASE(regs_ptr) ((uint8_t *)(void *)(regs_ptr) + SIMD_VM_MEM_OFFSET)

/* If this fails, SIMD_VM_MEM_BASE is wrong and the handlers would corrupt memory. */
#if defined(__STDC_VERSION__) && __STDC_VERSION__ >= 201112L
_Static_assert(offsetof(SimdVmState, memory) == SIMD_VM_MEM_OFFSET,
               "SimdVmState.memory is not immediately after regs[]");
#endif

static int handler_nop(uint64_t *regs, const uint8_t *opcodes, size_t pc) {
    (void)regs; (void)opcodes; (void)pc;
    return 1;
}

static int handler_add(uint64_t *regs, const uint8_t *opcodes, size_t pc) {
    uint8_t dst = opcodes[pc + 1] & 0x0F;
    uint8_t src = opcodes[pc + 2] & 0x0F;
    regs[dst] = regs[dst] + regs[src];
    return 3;
}

static int handler_sub(uint64_t *regs, const uint8_t *opcodes, size_t pc) {
    uint8_t dst = opcodes[pc + 1] & 0x0F;
    uint8_t src = opcodes[pc + 2] & 0x0F;
    regs[dst] = regs[dst] - regs[src];
    return 3;
}

static int handler_mul(uint64_t *regs, const uint8_t *opcodes, size_t pc) {
    uint8_t dst = opcodes[pc + 1] & 0x0F;
    uint8_t src = opcodes[pc + 2] & 0x0F;
    regs[dst] = regs[dst] * regs[src];
    return 3;
}

static int handler_xor(uint64_t *regs, const uint8_t *opcodes, size_t pc) {
    uint8_t dst = opcodes[pc + 1] & 0x0F;
    uint8_t src = opcodes[pc + 2] & 0x0F;
    regs[dst] = regs[dst] ^ regs[src];
    return 3;
}

static int handler_and(uint64_t *regs, const uint8_t *opcodes, size_t pc) {
    uint8_t dst = opcodes[pc + 1] & 0x0F;
    uint8_t src = opcodes[pc + 2] & 0x0F;
    regs[dst] = regs[dst] & regs[src];
    return 3;
}

static int handler_or(uint64_t *regs, const uint8_t *opcodes, size_t pc) {
    uint8_t dst = opcodes[pc + 1] & 0x0F;
    uint8_t src = opcodes[pc + 2] & 0x0F;
    regs[dst] = regs[dst] | regs[src];
    return 3;
}

static int handler_load(uint64_t *regs, const uint8_t *opcodes, size_t pc) {
    uint8_t dst = opcodes[pc + 1] & 0x0F;
    uint8_t addr_reg = opcodes[pc + 2] & 0x0F;
    uint64_t addr = regs[addr_reg];
    if (addr < 65536) {
        uint8_t *mem = SIMD_VM_MEM_BASE(regs);
        regs[dst] = (uint64_t)mem[addr];
    }
    return 3;
}

static int handler_store(uint64_t *regs, const uint8_t *opcodes, size_t pc) {
    uint8_t src = opcodes[pc + 1] & 0x0F;
    uint8_t addr_reg = opcodes[pc + 2] & 0x0F;
    uint64_t addr = regs[addr_reg];
    if (addr < 65536) {
        uint8_t *mem = SIMD_VM_MEM_BASE(regs);
        mem[addr] = (uint8_t)(regs[src] & 0xFF);
    }
    return 3;
}

static int handler_jmp(uint64_t *regs, const uint8_t *opcodes, size_t pc) {
    (void)regs;
    uint32_t target = (uint32_t)opcodes[pc + 1]
                    | ((uint32_t)opcodes[pc + 2] << 8)
                    | ((uint32_t)opcodes[pc + 3] << 16)
                    | ((uint32_t)opcodes[pc + 4] << 24);
    regs[14] = target;
    return 5;
}

static simd_handler_fn handlers[SIMD_VM_MAX_HANDLERS] = {
    handler_nop, handler_add, handler_sub, handler_mul,
    handler_xor, handler_and, handler_or, handler_load,
    handler_store, handler_jmp,
};

/* Index of handler_jmp in the table above.  The dispatch loops must know
 * which opcode transfers control: a jump does not advance linearly, it
 * replaces pc.  Positional, like handler_operand_bytes -- keep in step. */
#define SIMD_OP_JMP 9

/* Count of implemented handlers in the table above (indices 0..9).  Table
 * slots beyond it are NULL and halt; validity checks must use this, not a
 * bare literal. */
#define SIMD_VM_IMPLEMENTED_OPS 10

/* Control-flow transfer after a handler runs.  Linear handlers advance pc
 * by their instruction length; a jump instead replaces pc with the target
 * the handler placed in regs[14] -- the channel the loop-bound check
 * `regs[14] < num_opcodes` was always shaped for, but no loop ever read
 * (line audit LA-064): every jump executed as a five-byte no-op and fell
 * through sequentially.
 *
 * Fail-closed, never loosening: an out-of-bounds target HALTS the VM
 * instead of executing or wrapping.  Clamping or modulo-ing the target
 * would silently corrupt control flow; falling through would execute code
 * the program never intended.  Returns -1 when the VM must halt. */
static int simd_vm_advance_pc(SimdVmState *vm, uint8_t op, size_t *pc,
                              int advance, size_t num_opcodes) {
    if (op == SIMD_OP_JMP) {
        if (vm->regs[14] >= num_opcodes) {
            return -1;
        }
        *pc = (size_t)vm->regs[14];
        return 0;
    }
    *pc += (size_t)advance;
    return 0;
}

/* Bytes each handler needs: it is the instruction length, and therefore how far
 * past pc it may read. The dispatch loops check it, so a truncated operand run
 * halts instead of reading past the opcode buffer -- handler_jmp reads pc+4 and
 * the arithmetic handlers read pc+2, and nothing used to verify those existed.
 * Must stay in step with handlers[] above. */
static const uint8_t handler_operand_bytes[SIMD_VM_MAX_HANDLERS] = {
    1, 3, 3, 3, 3, 3, 3, 3, 3, 5,
};

void simd_vm_init(SimdVmState *vm) {
    memset(vm, 0, sizeof(SimdVmState));
    memcpy(vm->handlers, handlers, sizeof(handlers));
    vm->use_simd = simd_available();
}

int simd_opcode_decode(const uint8_t *opcodes, size_t num_opcodes,
                       uint8_t *decoded, size_t decoded_cap,
                       size_t *decoded_count) {
    if (!opcodes || !decoded || !decoded_count) return -1;
    /* The old signature had no capacity: it wrote num_opcodes bytes into
     * the caller's buffer unconditionally -- an unbounded write whenever
     * the caller sized the buffer smaller than the input (LA-065). */
    if (decoded_cap < num_opcodes) return -1;
    for (size_t i = 0; i < num_opcodes; i++) {
        uint8_t op = opcodes[i];
        decoded[i] = (op < SIMD_VM_IMPLEMENTED_OPS) ? 1 : 0;
    }
    *decoded_count = num_opcodes;
    return 0;
}

#if defined(__x86_64__) && defined(__SSE4_1__)
static int simd_dispatch_sse(SimdVmState *vm, const uint8_t *opcodes, size_t num_opcodes) {
    size_t pc = vm->pc;
    while (pc < num_opcodes && !vm->halted && vm->regs[14] < num_opcodes) {
        if (pc + 16 <= num_opcodes) {
            /* Batch-read a 16-byte window anchored at pc. Instructions are
             * variable-length, so pc must advance by each handler's instruction
             * length -- the old loop stepped pc one byte per iteration in
             * lockstep with the window index, re-executing operand bytes as
             * opcodes and diverging from the scalar semantics on every
             * multi-byte instruction. The window is re-anchored whenever pc
             * leaves it; opcode bytes are fetched by their offset from the
             * anchor, which stays exact across multi-byte advances. */
            __m128i chunk = _mm_loadu_si128((const __m128i*)(opcodes + pc));
            uint8_t temp[16];
            _mm_storeu_si128((__m128i*)temp, chunk);
            size_t base = pc;
            while (pc - base < 16 && pc < num_opcodes && !vm->halted
                   && vm->regs[14] < num_opcodes) {
                uint8_t op = temp[pc - base];
                /* Unknown opcodes used to clamp to zero -- handler_nop --
                 * so malformed or mutated bytecode silently executed as a
                 * stream of no-ops instead of failing (line audit LA-065).
                 * Fail-closed: anything without an implemented handler
                 * halts the VM.  Bytes 10..31 already halt through the NULL
                 * table entries; bytes 32+ now halt here instead of
                 * becoming nop. */
                if (op >= SIMD_VM_MAX_HANDLERS) {
                    vm->halted = 1;
                    break;
                }
                simd_handler_fn handler = vm->handlers[op];
                if (!handler) {
                    vm->halted = 1;
                    break;
                }
                if (pc + handler_operand_bytes[op] > num_opcodes) {
                    vm->halted = 1;
                    break;
                }
                int advance = handler(vm->regs, opcodes, pc);
                if (simd_vm_advance_pc(vm, op, &pc, advance, num_opcodes) != 0) {
                    vm->halted = 1;
                    break;
                }
            }
        } else {
            uint8_t op = opcodes[pc];
            if (op >= SIMD_VM_MAX_HANDLERS) {
                vm->halted = 1;
                break;
            }
            simd_handler_fn handler = vm->handlers[op];
            if (handler) {
                if (pc + handler_operand_bytes[op] > num_opcodes) {
                    vm->halted = 1;
                    break;
                }
                int advance = handler(vm->regs, opcodes, pc);
                if (simd_vm_advance_pc(vm, op, &pc, advance, num_opcodes) != 0) {
                    vm->halted = 1;
                    break;
                }
            } else {
                vm->halted = 1;
            }
        }
    }
    vm->pc = pc;
    return vm->halted ? 1 : 0;
}
#endif

int simd_dispatch(SimdVmState *vm, const uint8_t *opcodes, size_t num_opcodes) {
    if (!vm || !opcodes || num_opcodes == 0) return -1;

#if defined(__x86_64__) && defined(__SSE4_1__)
    if (vm->use_simd) {
        return simd_dispatch_sse(vm, opcodes, num_opcodes);
    }
#endif

    return simd_dispatch_scalar(vm, opcodes, num_opcodes);
}

int simd_dispatch_scalar(SimdVmState *vm, const uint8_t *opcodes, size_t num_opcodes) {
    if (!vm || !opcodes) return -1;

    size_t pc = vm->pc;
    while (pc < num_opcodes && !vm->halted && vm->regs[14] < num_opcodes) {
        uint8_t op = opcodes[pc];
        /* Fail-closed like the SSE paths: unknown opcodes halt rather
         * than clamping to nop (line audit LA-065). */
        if (op >= SIMD_VM_MAX_HANDLERS) {
            vm->halted = 1;
            break;
        }
        simd_handler_fn handler = vm->handlers[op];
        if (handler) {
            int advance;
            if (pc + handler_operand_bytes[op] > num_opcodes) {
                vm->halted = 1;
                break;
            }
            advance = handler(vm->regs, opcodes, pc);
            if (simd_vm_advance_pc(vm, op, &pc, advance, num_opcodes) != 0) {
                vm->halted = 1;
                break;
            }
        } else {
            vm->halted = 1;
        }
    }
    vm->pc = pc;
    return vm->halted ? 1 : 0;
}
