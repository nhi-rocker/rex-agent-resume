// Darwin ABI adapter. Only inspect the process that launched this helper.
#include <libproc.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

// NUL-delimited paths. -1: incomplete scan, -2: grow the output buffer.
static pid_t owner = 0;
int64_t parent_paths(uint8_t *out, size_t capacity) {
    pid_t pid = owner ? owner : getppid();
    if (pid <= 1) return -1;

    int estimate = proc_pidinfo(pid, PROC_PIDLISTFDS, 0, NULL, 0);
    if (estimate <= 0 || estimate > 8 * 1024 * 1024) return -1;
    int size = estimate + 32 * (int)sizeof(struct proc_fdinfo);
    struct proc_fdinfo *fds = malloc((size_t)size);
    if (!fds) return -1;
    int n = proc_pidinfo(pid, PROC_PIDLISTFDS, 0, fds, size);
    int64_t result = -1;
    if (n <= 0 || n >= size || n % sizeof(*fds)) goto done;

    size_t used = 0;
    for (size_t i = 0; i < (size_t)n / sizeof(*fds); i++) {
        if (fds[i].proc_fdtype != PROX_FDTYPE_VNODE) continue;
        struct vnode_fdinfowithpath vnode = {0};
        int bytes = proc_pidfdinfo(pid, fds[i].proc_fd, PROC_PIDFDVNODEPATHINFO,
                                   &vnode, sizeof(vnode));
        if (bytes != sizeof(vnode)) goto done;
        const char *path = vnode.pvip.vip_path;
        size_t len = strnlen(path, sizeof(vnode.pvip.vip_path));
        if (len == sizeof(vnode.pvip.vip_path)) goto done;
        if (len == 0) continue;
        if (len >= capacity - used) {
            result = -2;
            goto done;
        }
        memcpy(out + used, path, len + 1);
        used += len + 1;
    }
    if (owner || getppid() == pid) result = (int64_t)used;
done:
    free(fds);
    return result;
}

// Optional monitor mode. The zsh launcher waits for this process to return
// before exec'ing agy. Pin its identity via NOTE_EXIT before releasing it.
#include <CommonCrypto/CommonDigest.h>
#include <errno.h>
#include <pthread.h>
#include <sys/event.h>
#include <time.h>

static int queue_fd = -1;

// Only fork in a single-threaded runtime. Failure never prevents agent launch.
int64_t start_monitor(void) {
    pid_t parent = getppid();
    int ready[2];
    if (parent <= 1 || !isatty(STDOUT_FILENO) || pthread_is_threaded_np() ||
        pipe(ready) < 0) return -1;
    pid_t child = fork();
    if (child < 0) return -1;
    if (child > 0) {
        close(ready[1]);
        char mark;
        ssize_t n;
        do { n = read(ready[0], &mark, 1); } while (n < 0 && errno == EINTR);
        close(ready[0]);
        return n == 1 ? 0 : -1;
    }
    close(ready[0]);
    if (setsid() < 0) _exit(2);
    queue_fd = kqueue();
    struct kevent ev;
    EV_SET(&ev, parent, EVFILT_PROC, EV_ADD | EV_ONESHOT, NOTE_EXIT, 0, NULL);
    if (queue_fd < 0 || kevent(queue_fd, &ev, 1, NULL, 0, NULL) < 0) _exit(2);
    owner = parent;
    if (write(ready[1], "1", 1) != 1) _exit(2);
    close(ready[1]);
    return parent;
}

int32_t owner_alive(uint32_t milliseconds) {
    struct timespec timeout = {milliseconds / 1000, (milliseconds % 1000) * 1000000L};
    struct kevent ev;
    return kevent(queue_fd, NULL, 0, &ev, 1, &timeout) == 0;
}

int64_t timestamp_seconds(void) { return time(NULL); }

int32_t system_sha256(const uint8_t *data, size_t len, uint8_t *digest, size_t capacity) {
    if (len > UINT32_MAX || capacity != CC_SHA256_DIGEST_LENGTH) return 0;
    return CC_SHA256(data, (CC_LONG)len, digest) != NULL;
}
