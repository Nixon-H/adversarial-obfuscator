# VM Snapshot/Restore Nonce Test (AI-assisted, Devin CLI)

**Model/tool:** Devin CLI local agent, `swe-2-1` free model, autonomous sandboxed run.
**This is AI-assisted local experimentation, not an independent human review.**

> **2026-12-22 extended-result update:** this file is preserved as the exact
> record of one internal-qcow2-snapshot run. Its negative result remains true
> for that run, but it must **not** be cited as a safety result. Later repeats
> and external memory-state migration-file trials in
> `vm_snapshot_nonce_extended.md` observed repeated post-restore `getrandom`
> outputs when no VM generation ID was configured, and no reuse in bounded
> vmgenid-enabled control trials.

# QEMU snapshot/restore nonce-reuse experiment

**Experiment date:** 2026-12-22  
**Working directory:** `<operator-local>/devin-vm-snapshot`  
**Result:** **No nonce reuse was observed in this run.**

The restore itself demonstrably worked: after `loadvm snap1`, the probe's in-memory sequence counter rewound from 16 back to 11 and emitted sequence numbers 11 through 16 a second time. However, every one of those replayed `getrandom()` outputs was different. All 23 captured random values were unique.

Important comparison nuance: sequence numbers 11–16 were first emitted **after `savevm` but before `loadvm`**, then emitted again **after `loadvm`**. Those are the meaningful before/after-restore pairs, because they are two executions of the same post-snapshot code path. Lines 0–10 were already emitted before the snapshot and therefore were not expected to replay; execution after restore resumed at the first post-snapshot sequence number, 11.

## Environment

- Host: `Linux nixon 7.3.4+deb13-amd64 #1 SMP PREEMPT_DYNAMIC Debian 7.3.4-1~bpo13+1 (2026-11-15) x86_64 GNU/Linux`
- Guest kernel image: `/boot/vmlinuz-7.3.4+deb13-amd64`
  - size: 14,505,920 bytes
  - timestamp: `Nov 16 04:00`
- QEMU: `QEMU emulator version 10.0.13 (Debian 1:10.0.13+ds-0+deb13u1)`
- qemu-img: `qemu-img version 10.0.13 (Debian 1:10.0.13+ds-0+deb13u1)`
- Compiler: `gcc (Debian 14.2.0-19) 14.2.0`
- cpio: `cpio (GNU cpio) 2.15`
- Acceleration: TCG (`-accel tcg`)
- `/dev/kvm`: absent (`ls: cannot access '/dev/kvm': No such file or directory`)
- QEMU CPU/model options: none specified, so QEMU's default x86_64 machine/CPU behavior applied
- Probe randomness request: 32 bytes from `getrandom(2)`, rendered as 64 lowercase hexadecimal characters

## Exact build commands

```sh
cat > probe.c <<'PROBE_EOF'
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/random.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <time.h>
#include <unistd.h>

static void setup_console(void) {
    mkdir("/dev", 0755);
    if (mknod("/dev/console", S_IFCHR | 0600, makedev(5, 1)) < 0 && errno != EEXIST) {
        /* The kernel may already have provided console fds; keep going. */
    }
    int fd = open("/dev/console", O_WRONLY | O_NOCTTY);
    if (fd >= 0) {
        dup2(fd, STDOUT_FILENO);
        dup2(fd, STDERR_FILENO);
        if (fd > STDERR_FILENO)
            close(fd);
    }
    setvbuf(stdout, NULL, _IOLBF, 0);
}

int main(void) {
    setup_console();

    unsigned long long seq = 0;
    for (;;) {
        unsigned char rnd[32];
        size_t off = 0;
        while (off < sizeof(rnd)) {
            ssize_t n = getrandom(rnd + off, sizeof(rnd) - off, 0);
            if (n < 0) {
                perror("getrandom");
                _exit(1);
            }
            off += (size_t)n;
        }

        printf("NONCE %llu ", seq++);
        for (size_t i = 0; i < sizeof(rnd); i++)
            printf("%02x", rnd[i]);
        printf("\n");
        fflush(stdout);
        fsync(STDOUT_FILENO);

        struct timespec ts = { .tv_sec = 0, .tv_nsec = 500000000L };
        nanosleep(&ts, NULL);
    }
}
PROBE_EOF

gcc -static -O2 probe.c -o init
mkdir -p root
cp init root/init
chmod 0755 root/init
(cd root && find . | cpio -o -H newc | gzip -9) > initramfs.cpio.gz
```

Build verification performed:

```sh
ls -l probe.c init initramfs.cpio.gz root/init
file init
ldd init
sha256sum probe.c init initramfs.cpio.gz
```

`file init` reported a statically linked x86-64 ELF; `ldd init` reported `not a dynamic executable`.

## Exact QEMU/monitor commands

The disk was created with:

```sh
qemu-img create -f qcow2 state.qcow2 64M
```

The exact QEMU argv logged by the driver was:

```sh
qemu-system-x86_64 \
  -accel tcg \
  -m 512 \
  -kernel /boot/vmlinuz-7.3.4+deb13-amd64 \
  -initrd initramfs.cpio.gz \
  -append 'console=ttyS0 rdinit=/init panic=-1 loglevel=1' \
  -nographic \
  -serial file:serial.log \
  -monitor unix:mon.sock,server,nowait \
  -drive file=state.qcow2,if=virtio,format=qcow2
```

The monitor socket commands, in order, were exactly:

```text
savevm snap1
loadvm snap1
quit
```

The automation waited until the serial log contained several NONCE lines, sent `savevm snap1`, slept approximately three seconds, sent `loadvm snap1`, slept approximately three more seconds, then sent `quit`. The complete implementation is preserved as `experiment_driver.py`; monitor input/output is preserved in `monitor_transcript.log`.

## Automation and analysis execution commands

The driver was made executable and run with:

```sh
chmod +x experiment_driver.py
./experiment_driver.py
```

Post-run analysis and evidence commands were:

```sh
chmod +x analyze_serial.py
./analyze_serial.py > nonce_analysis.txt
qemu-img snapshot -l state.qcow2
qemu-img info state.qcow2
sha256sum probe.c init initramfs.cpio.gz serial.log experiment_driver.py experiment_events.log monitor_transcript.log analyze_serial.py nonce_analysis.txt
```

## Experiment timeline

These are the exact events captured in `experiment_events.log` (timestamps are UTC):

```text
2026-12-22T17:37:45.352+00:00 qemu command: qemu-system-x86_64 -accel tcg -m 512 -kernel /boot/vmlinuz-7.3.4+deb13-amd64 -initrd initramfs.cpio.gz -append 'console=ttyS0 rdinit=/init panic=-1 loglevel=1' -nographic -serial file:serial.log -monitor unix:mon.sock,server,nowait -drive file=state.qcow2,if=virtio,format=qcow2
2026-12-22T17:37:45.353+00:00 qemu started pid=16
2026-12-22T17:37:55.112+00:00 observed 10 NONCE lines; sending savevm snap1
2026-12-22T17:37:55.294+00:00 savevm response transcript length=385
2026-12-22T17:37:58.294+00:00 3 seconds after savevm; nonce count=16; sending loadvm snap1
2026-12-22T17:37:58.381+00:00 loadvm response transcript length=385
2026-12-22T17:38:01.382+00:00 3 seconds after loadvm; nonce count=22; sending quit
2026-12-22T17:38:01.383+00:00 quit response transcript length=112
2026-12-22T17:38:01.415+00:00 qemu finished rc=0; final nonce count=22
```

The driver's counts used an anchored `^NONCE` regular expression. `NONCE 0` was concatenated onto boot-loader/terminal-control output in the raw serial stream, so it did not match that anchored expression. Consequently, when the driver reported 10 lines at the snapshot trigger, emissions 0 through 10 were actually present. This counting detail does not change the result. The final regex over all NONCE tokens finds 23 emissions.

The monitor transcript contained no error text for `savevm` or `loadvm`; it consists of the monitor banner, echoed commands, and prompts. The QEMU process exited with status 0.

The snapshot remained visible in the qcow2 image after the run:

```text
Snapshot list:
ID      TAG               VM_SIZE                DATE        VM_CLOCK     ICOUNT
1       snap1             101 MiB 2026-12-22 23:07:55  0000:00:09.647         --
```

The `DATE` above is QEMU's host-local timestamp display; the host local timezone was UTC+05:30.

## Raw NONCE lines

These are the exact NONCE tokens extracted from `serial.log`, in emission order. In the raw file, the first token is preceded on the same physical serial line by boot output and terminal escape bytes; the token itself is reproduced exactly here.

```text
NONCE 0 c44d9222e47a3ff169f6740f72d3ce55caca2dfbf165601940ae05902d1e609a
NONCE 1 cd5fadac3d2f795eb2f4ee22795d0e2e7a3cbddcb0ea37c29d1e7e5080d7791f
NONCE 2 b0f17ca70464b85572820e92051a3c8e79f2dd3c3314119bea57c29ba07cff7d
NONCE 3 d82fe56cfef7994e536f964fc9e1514bd4ac6d0213433fde6e67e732324e1fa2
NONCE 4 7717065c40ba8648a0d7d1e8dd61b647d1fdaf3a6ab3f4fa36ae8c2fb65a576e
NONCE 5 3fd7d02b1cd1292f0712247e1a5b327404a2013f8300bee25e937cd8b53e15bf
NONCE 6 083dc324c80dc7cddcf9c9f985f46698948217442f44684fcedb917bcd025cb3
NONCE 7 31a84892c4cecace1a87a5fd44f41717eb9f142531eca019e9a25fc82b453c57
NONCE 8 0da18e3fcaffe1721e1a9cb0ec9ddf072448ac43790b987ecfeb9e6ad97e61ff
NONCE 9 070317e1f8096f9cfd2f3b6b48a0a6c6d6375a754bc75677500a2e54f846e3aa
NONCE 10 859462fcd26285284f7fa99f65ed03c7f2f1a18c1899d4cf891728cb63549fbd
NONCE 11 2b087d3315d238f550c86e8ec1e23de286c1c4fcd23719e9a19f0bd32ddf7466
NONCE 12 33f931e1a5157d2e6ab561eccd1f733aadc3cae5adceb3fa153412f0d1301834
NONCE 13 6e14233c2e0205598809d989bcaa23fc1850526856da5c91597095058bd6b886
NONCE 14 deda76bbdb19be423b74cfbb27ebc12005383b795c4c8b9c5f6f6e9c3ec20ebc
NONCE 15 f355d2a23d0dbd0f19d53949e50024a6b3ae6b959b8221c85305ccad2b3ee302
NONCE 16 22fae216a1025d3012c4651839651bbf43321c683c515d5679a7d76fc0bfbb0a
NONCE 11 6c0121089dd261975afa8ff46fc55818ab6f1befc48c8cad1006a658bf76efd3
NONCE 12 fcb9bd8b9a4e878ffc1c36b3aa49c1b825db35252713be9e786188366b903a97
NONCE 13 38ab1b3b4b4104f9dfb88ea73283dd82370fca8ba7c672ae0858152a8fcf3b72
NONCE 14 a4aae4e067b30bdc4430e449a6e4c0b8cb6ea549b6908bbf1dd50546908fc934
NONCE 15 a5e01f3ad99487dff95a020b13dc0509193d68aa23d1fbdabdeb1f89b4980c5e
NONCE 16 7324c8b7395cc0bdda15d498e4c1e9f3bded9f72cd8d9f6381bc2a36e1deac5a
```

## Side-by-side replay comparison

| sequence | first execution after snapshot, before restore | second execution after restore | identical? |
|---:|:---|:---|:---:|
| 11 | `2b087d3315d238f550c86e8ec1e23de286c1c4fcd23719e9a19f0bd32ddf7466` | `6c0121089dd261975afa8ff46fc55818ab6f1befc48c8cad1006a658bf76efd3` | no |
| 12 | `33f931e1a5157d2e6ab561eccd1f733aadc3cae5adceb3fa153412f0d1301834` | `fcb9bd8b9a4e878ffc1c36b3aa49c1b825db35252713be9e786188366b903a97` | no |
| 13 | `6e14233c2e0205598809d989bcaa23fc1850526856da5c91597095058bd6b886` | `38ab1b3b4b4104f9dfb88ea73283dd82370fca8ba7c672ae0858152a8fcf3b72` | no |
| 14 | `deda76bbdb19be423b74cfbb27ebc12005383b795c4c8b9c5f6f6e9c3ec20ebc` | `a4aae4e067b30bdc4430e449a6e4c0b8cb6ea549b6908bbf1dd50546908fc934` | no |
| 15 | `f355d2a23d0dbd0f19d53949e50024a6b3ae6b959b8221c85305ccad2b3ee302` | `a5e01f3ad99487dff95a020b13dc0509193d68aa23d1fbdabdeb1f89b4980c5e` | no |
| 16 | `22fae216a1025d3012c4651839651bbf43321c683c515d5679a7d76fc0bfbb0a` | `7324c8b7395cc0bdda15d498e4c1e9f3bded9f72cd8d9f6381bc2a36e1deac5a` | no |

Automated analysis summary:

```text
total NONCE emissions: 23
unique NONCE sequence numbers: 17
unique random values: 23
sequence numbers emitted more than once: [11, 12, 13, 14, 15, 16]
sequence numbers with identical repeated random values: []
random values occurring more than once anywhere in the log: []
```

## Interpretation

**2026-12-22 update:** the negative random-value comparison below is a
single-sample historical observation only. Later repeated internal and
external memory-state restore trials showed that initial post-restore random
outputs can repeat; use `vm_snapshot_nonce_extended.md` for the current
bounded operational conclusion.

The sequence counter is ordinary userspace process memory. Its exact replay (11–16 followed again by 11–16) is positive evidence that QEMU restored the guest to the snapshot point. Therefore, this is not a case where `loadvm` silently failed.

The random bytes are produced by the guest kernel's `getrandom(2)` implementation. Those byte strings did **not** replay. In this run, restoring the VM snapshot restored the probe's control-flow state but did not cause the subsequent kernel random outputs to repeat.

This result is consistent with the guest kernel random subsystem not behaving as a simple userspace deterministic counter whose entire future output is fixed only by restored process memory. The experiment did not isolate the precise mechanism responsible for divergence; possibilities include continued kernel entropy mixing from interrupt/device/architectural sources and implementation details of the modern Linux random subsystem. This report does not claim which specific mechanism caused the difference.

## Limitations

1. **Single run, small sample:** six replayed sequence numbers were captured. This demonstrates what happened in this run; it is not a proof that nonce reuse is impossible under every kernel/QEMU/configuration.
2. **TCG only:** `/dev/kvm` was unavailable, so hardware-accelerated virtualization was not tested.
3. **Default QEMU machine/CPU:** no explicit `-cpu` or machine type was specified. Architectural random instructions, CPU features, timer behavior, and device models may differ under other configurations.
4. **Immediate in-process restore:** `savevm` and `loadvm` were issued within the same QEMU process a few seconds apart. Quit/restart, live migration, external snapshots, or restore on another host may behave differently.
5. **Modern kernel only:** the guest was the host's Linux `7.3.4+deb13-amd64` image. Older or differently configured kernels may behave differently.
6. **No internal kernel instrumentation:** the exact entropy path inside `getrandom(2)` was not traced or measured.
7. **Serial parsing detail:** boot output and terminal escape bytes were concatenated with `NONCE 0` in the raw serial stream, so anchored line matching misses it. Analysis therefore used a regex over NONCE tokens anywhere in the byte stream.
8. **Nonce encoding interpretation:** the probe read 32 random bytes and printed their hex encoding, producing 64 hex characters. If “32-byte hex” was intended to mean 32 hexadecimal characters instead, this run used the other common interpretation; the reuse comparison itself is unaffected.

## Preserved artifacts and SHA-256 hashes

```text
8878f605dbb618908daeed82f9c16ab01c74b936ba097c8fa88838fedb886ab4  probe.c
7eb8ccc49e6e7cca2fe76d0e51cc46f769005c80b260dd615a5204604d9e7c4e  init
a23bbf04cef02b89819655f289eb67191bd56979bc1a76a878242b9efe27afe6  initramfs.cpio.gz
fa3a1201cf6caebad42f974d8933dd57c739837c7adf8a319759c44fe0f85203  serial.log
da215354f38d054922a54591ec5e25f5785fd3c05338453bf06970abf025794f  experiment_driver.py
db59f7563424d9abf99bd1ae0ab0318b6ea1a32688484575a89a82e9edfe2d92  experiment_events.log
c4ebd33c5e6b747fc065982cf49c47a9fbffe6a74194a1a42727aae964bafb38  monitor_transcript.log
912028eaf43fe5db33bbff76f659998360c5a9f0c46c6c64a9266b962f5e9191  analyze_serial.py
b288c1113c80b852df1cad7541d98dc27a69ba940850a5d1e5aff7e726b62fb0  nonce_analysis.txt
```

Primary artifacts preserved in the working directory:

- `probe.c` — PID 1 probe source
- `init` — static probe executable
- `initramfs.cpio.gz` — booted initramfs
- `state.qcow2` — qcow2 disk containing `snap1`
- `experiment_driver.py` — automation that started QEMU and issued monitor commands
- `serial.log` — raw serial console output
- `monitor_transcript.log` — raw monitor interaction transcript
- `experiment_events.log` — timestamped automation events
- `analyze_serial.py` — parser/comparison script
- `nonce_analysis.txt` — generated analysis output
- `qemu-host.stdout` and `qemu-host.stderr` — QEMU host-side output (both empty in this run)
