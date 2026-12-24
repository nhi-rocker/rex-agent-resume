// Darwin ABI adapter. Only inspect our test harness (the direct parent).
#include <libproc.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

// NUL-delimited paths. -1: incomplete scan, -2: grow the output buffer.
int64_t parent_paths(uint8_t *out, size_t capacity) {
    pid_t pid = getppid();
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
    if (getppid() == pid) result = (int64_t)used;
done:
    free(fds);
    return result;
}
