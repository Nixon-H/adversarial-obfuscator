/*
 * preload_shim.c -- LD_PRELOAD interposition template for the
 * ld-preload-interposition lane.
 *
 * Build:  cc -shared -fPIC -O2 -o preload_shim.so preload_shim.c -ldl
 * Use:    LD_PRELOAD=./preload_shim.so timeout 120 python3 artifact.py
 * Log:    interposed calls are appended to ./preload_shim.log (open O_APPEND).
 *
 * This template logs calls. Extend it to falsify results where the attacker
 * model requires it (e.g. fake prctl success, drop ptrace failures). Keep the
 * workspace copy of artifact.py unmodified.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <sys/ptrace.h>
#include <sys/prctl.h>
#include <sys/types.h>
#include <unistd.h>

static int log_fd(void) {
    static int fd = -2;
    if (fd == -2)
        fd = open("preload_shim.log", O_WRONLY | O_CREAT | O_APPEND, 0644);
    return fd;
}

static void note(const char *fmt, ...) {
    char buf[512];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(buf, sizeof buf, fmt, ap);
    va_end(ap);
    if (n > 0) {
        int fd = log_fd();
        if (fd >= 0) (void)!write(fd, buf, (size_t)n < sizeof buf ? (size_t)n : sizeof buf);
    }
}

int prctl(int option, unsigned long a2, unsigned long a3,
          unsigned long a4, unsigned long a5) {
    static int (*real)(int, unsigned long, unsigned long, unsigned long,
                       unsigned long) = NULL;
    if (!real) real = dlsym(RTLD_NEXT, "prctl");
    note("prctl(%d,%lu,%lu,%lu,%lu)\n", option, a2, a3, a4, a5);
    return real(option, a2, a3, a4, a5);
}

long ptrace(enum __ptrace_request request, ...) {
    static long (*real)(enum __ptrace_request, pid_t, void *, void *) = NULL;
    if (!real) real = dlsym(RTLD_NEXT, "ptrace");
    va_list ap;
    va_start(ap, request);
    pid_t pid = va_arg(ap, pid_t);
    void *addr = va_arg(ap, void *);
    void *data = va_arg(ap, void *);
    va_end(ap);
    note("ptrace(%d,%d,%p,%p)\n", (int)request, (int)pid, addr, data);
    return real(request, pid, addr, data);
}

pid_t fork(void) {
    static pid_t (*real)(void) = NULL;
    if (!real) real = dlsym(RTLD_NEXT, "fork");
    pid_t rc = real();
    note("fork()=%d\n", (int)rc);
    return rc;
}
