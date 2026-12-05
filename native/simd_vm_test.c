#include "simd_vm.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int g_failed = 0;

#define TEST(name, expr) do { \
    if (!(expr)) { \
        fprintf(stderr, "FAIL: %s\n", name); \
        g_failed = 1; \
    } else { \
        printf("PASS: %s\n", name); \
    } \
} while(0)

/* Regression: the load/store window used to start 4096 bytes into memory and run
 * 4096 bytes past it, so a store at a high address wrote through pc, halted and the
 * handlers[] function-pointer table -- payload data reaching the opcode dispatch
 * table. These two cases pin the correct window. */
static void test_memory_window(void) {
    SimdVmState vm;
    simd_vm_init(&vm);

    /* Round-trip at the very last byte of memory. */
    vm.regs[0] = 65535;
    vm.regs[1] = 0xAB;
    uint8_t opcodes_store[] = { 8 /* store */, 1, 0, 0 };
    simd_dispatch_scalar(&vm, opcodes_store, sizeof(opcodes_store));
    TEST("store at 65535 lands in memory", vm.memory[65535] == 0xAB);
    TEST("store at 65535 leaves pc intact", vm.pc <= sizeof(opcodes_store));

    /* The dispatch table must be untouched by a store at the top of memory. */
    SimdVmState before;
    memcpy(&before.handlers, &vm.handlers, sizeof(vm.handlers));
    vm.regs[0] = 65535;
    vm.regs[1] = 0xFF;
    simd_dispatch_scalar(&vm, opcodes_store, sizeof(opcodes_store));
    TEST("store at 65535 does not corrupt handlers[]",
         memcmp(&before.handlers, &vm.handlers, sizeof(vm.handlers)) == 0);

    /* First byte maps to memory[0], not regs[0]. */
    SimdVmState v2;
    simd_vm_init(&v2);
    v2.regs[15] = 0xCD;          /* a register value that must survive */
    v2.regs[0] = 0;
    v2.regs[1] = 0x11;
    simd_dispatch_scalar(&v2, opcodes_store, sizeof(opcodes_store));
    TEST("store at 0 lands in memory[0]", v2.memory[0] == 0x11);
    TEST("store at 0 leaves regs[15] alone", v2.regs[15] == 0xCD);
}

/* Regression: handlers may read pc+1..pc+4 with nothing checking the buffer ends. */
static void test_operand_bounds(void) {
    SimdVmState vm;
    simd_vm_init(&vm);
    uint8_t truncated[] = { 9 /* jmp */, 0x01 };   /* needs 5 bytes, has 2 */
    int rc = simd_dispatch_scalar(&vm, truncated, sizeof(truncated));
    TEST("truncated operand run halts instead of reading past the buffer",
         rc == 1 || vm.halted);
}

/* Regression: handler_jmp wrote the target into regs[14] but every dispatch
 * loop only ever did pc += advance, so a jump executed as a five-byte no-op
 * and fell through (line audit LA-064).  These pin the corrected contract:
 * jumps transfer control, out-of-bounds targets halt fail-closed, and both
 * the scalar and SSE paths agree. */
static void test_jump_transfers_control(void) {
    /* load r1 <- mem[r0=0] (=7); jmp -> 11; add r1,r1 (must be skipped);
     * store r1 -> mem[r2=0].  If the jump falls through, the doubling add
     * runs and memory[0] ends at 14 instead of 7. */
    uint8_t prog[] = {
        7, 1, 0,            /* load r1, [r0] */
        9, 11, 0, 0, 0,     /* jmp 11 */
        1, 1, 1,            /* add r1, r1 -- the skip zone */
        8, 1, 2,            /* store r1 -> [r2] (r2 == 0) */
    };
    SimdVmState vm;
    simd_vm_init(&vm);
    vm.memory[0] = 7;
    simd_dispatch_scalar(&vm, prog, sizeof(prog));
    TEST("scalar jump skips the fall-through add", vm.memory[0] == 7);

    simd_vm_init(&vm);
    vm.memory[0] = 7;
    vm.use_simd = 1;
    simd_dispatch(&vm, prog, sizeof(prog));
    TEST("simd-dispatch jump skips the fall-through add", vm.memory[0] == 7);

    /* Control: the same program without the jump must run the add --
     * proves the skip zone is live code, not dead either way. */
    uint8_t prog_linear[] = {
        7, 1, 0,            /* load r1, [r0] */
        1, 1, 1,            /* add r1, r1 */
        8, 1, 2,            /* store r1 -> [r2] */
    };
    simd_vm_init(&vm);
    vm.memory[0] = 7;
    simd_dispatch_scalar(&vm, prog_linear, sizeof(prog_linear));
    TEST("linear control still executes every instruction", vm.memory[0] == 14);
}

static void test_jump_out_of_bounds_halts(void) {
    /* A target past the end of the opcode buffer is corruption, not control
     * flow: the VM must halt fail-closed rather than execute or wrap. */
    uint8_t prog[] = { 9, 0x27, 0x10, 0, 0 };   /* jmp 4135 */
    SimdVmState vm;
    simd_vm_init(&vm);
    simd_dispatch_scalar(&vm, prog, sizeof(prog));
    TEST("scalar out-of-bounds jump target halts", vm.halted == 1);

    simd_vm_init(&vm);
    vm.use_simd = 1;
    simd_dispatch(&vm, prog, sizeof(prog));
    TEST("simd-dispatch out-of-bounds jump target halts", vm.halted == 1);
}

/* Regression: opcodes outside the implemented range used to clamp to zero
 * -- handler_nop -- so malformed bytecode silently ran as no-ops instead of
 * failing (line audit LA-065).  They must halt fail-closed now. */
static void test_unknown_opcode_halts(void) {
    /* 0xFF is beyond every table bound. */
    uint8_t prog_bad[] = { 0xFF };
    SimdVmState vm;
    simd_vm_init(&vm);
    simd_dispatch_scalar(&vm, prog_bad, sizeof(prog_bad));
    TEST("scalar unknown opcode halts, not nop", vm.halted == 1);

    simd_vm_init(&vm);
    vm.use_simd = 1;
    simd_dispatch(&vm, prog_bad, sizeof(prog_bad));
    TEST("simd-dispatch unknown opcode halts, not nop", vm.halted == 1);

    /* 10 is inside MAX_HANDLERS but has no implemented handler -- already
     * halted before the fix; pinned so the two halt paths stay distinct. */
    uint8_t prog_unimpl[] = { 10 };
    simd_vm_init(&vm);
    simd_dispatch_scalar(&vm, prog_unimpl, sizeof(prog_unimpl));
    TEST("unimplemented in-range opcode halts", vm.halted == 1);

    /* Control: opcode 0 is a real nop and must still run clean. */
    uint8_t prog_nop2[] = { 0 };
    simd_vm_init(&vm);
    simd_dispatch_scalar(&vm, prog_nop2, sizeof(prog_nop2));
    TEST("real nop still executes without halting", vm.halted == 0);
}

static void test_decode_capacity_bound(void) {
    /* The decode API used to write num_opcodes bytes with no capacity
     * bound (LA-065).  It must now refuse an undersized buffer. */
    uint8_t ops[] = { 0, 1, 2, 3, 4 };
    uint8_t small[2] = { 0xAA, 0xAA };
    size_t count = 0;
    int rc = simd_opcode_decode(ops, sizeof(ops), small, sizeof(small), &count);
    TEST("decode refuses undersized buffer", rc == -1);
    TEST("undersized decode leaves count untouched", count == 0);

    uint8_t big[5] = { 0 };
    rc = simd_opcode_decode(ops, sizeof(ops), big, sizeof(big), &count);
    TEST("decode accepts correctly sized buffer", rc == 0);
    TEST("decode count matches input", count == 5);
}

int main(void) {
    test_memory_window();
    test_operand_bounds();
    test_jump_transfers_control();
    test_jump_out_of_bounds_halts();
    test_unknown_opcode_halts();
    test_decode_capacity_bound();

    int avail = simd_available();
    printf("simd_available() = %d\n", avail);

    SimdVmState vm;
    simd_vm_init(&vm);
    TEST("init pc == 0", vm.pc == 0);
    TEST("init halted == 0", vm.halted == 0);

    uint8_t opcodes[] = {0, 1, 2, 10, 3};
    uint8_t decoded[16] = {0};
    size_t decoded_count = 0;
    int ret = simd_opcode_decode(opcodes, 5, decoded, sizeof(decoded), &decoded_count);
    TEST("decode returns 0", ret == 0);
    TEST("decode count == 5", decoded_count == 5);
    TEST("decode op0 valid", decoded[0] == 1);
    TEST("decode op3 invalid (opcode 10 out of range)", decoded[3] == 0);

    simd_vm_init(&vm);
    uint8_t prog_nop[] = {0};
    ret = simd_dispatch_scalar(&vm, prog_nop, 1);
    TEST("scalar nop returns 0", ret == 0);
    TEST("scalar nop advances pc", vm.pc == 1);

    /* LA-066: these used to assert only the return code -- a handler that
     * misdecoded its operands or computed garbage still returned 0 and the
     * tests passed.  They now pin the destination-register VALUES.  The
     * operand encoding is one register nibble per byte: byte1 = dst,
     * byte2 = src. */
    simd_vm_init(&vm);
    vm.regs[0] = 5;
    vm.regs[1] = 10;
    uint8_t prog_add[] = {1, 0x00, 0x11};
    ret = simd_dispatch_scalar(&vm, prog_add, 3);
    TEST("scalar add returns 0", ret == 0);
    TEST("scalar add computes dst += src", vm.regs[0] == 15);

    simd_vm_init(&vm);
    vm.regs[0] = 20;
    vm.regs[1] = 7;
    uint8_t prog_sub[] = {2, 0x00, 0x11};
    ret = simd_dispatch_scalar(&vm, prog_sub, 3);
    TEST("scalar sub returns 0", ret == 0);
    TEST("scalar sub computes dst -= src", vm.regs[0] == 13);

    simd_vm_init(&vm);
    vm.regs[0] = 6;
    vm.regs[1] = 7;
    uint8_t prog_mul[] = {3, 0x00, 0x11};
    ret = simd_dispatch_scalar(&vm, prog_mul, 3);
    TEST("scalar mul returns 0", ret == 0);
    TEST("scalar mul computes dst *= src", vm.regs[0] == 42);

    simd_vm_init(&vm);
    vm.regs[0] = 0xFF;
    vm.regs[1] = 0x0F;
    uint8_t prog_xor[] = {4, 0x00, 0x11};
    ret = simd_dispatch_scalar(&vm, prog_xor, 3);
    TEST("scalar xor returns 0", ret == 0);
    TEST("scalar xor computes dst ^= src", vm.regs[0] == 0xF0);

    simd_vm_init(&vm);
    vm.regs[0] = 0xFF;
    vm.regs[1] = 0x0F;
    uint8_t prog_and[] = {5, 0x00, 0x11};
    ret = simd_dispatch_scalar(&vm, prog_and, 3);
    TEST("scalar and returns 0", ret == 0);
    TEST("scalar and computes dst &= src", vm.regs[0] == 0x0F);

    simd_vm_init(&vm);
    vm.regs[0] = 0xF0;
    vm.regs[1] = 0x0F;
    uint8_t prog_or[] = {6, 0x00, 0x11};
    ret = simd_dispatch_scalar(&vm, prog_or, 3);
    TEST("scalar or returns 0", ret == 0);
    TEST("scalar or computes dst |= src", vm.regs[0] == 0xFF);

    simd_vm_init(&vm);
    uint8_t prog_nop_dispatch[] = {0};
    ret = simd_dispatch(&vm, prog_nop_dispatch, 1);
    TEST("dispatch nop returns 0", ret == 0);

    return g_failed ? 1 : 0;
}
