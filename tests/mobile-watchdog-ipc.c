/* Exercise real Unix credentials/proc/pidfd/retirement with a private regular
 * file. The production entry's root/PID1/character/WDIOC guards are not bypassed
 * by any runtime option; this test calls the internal transport directly. */
#define _GNU_SOURCE
#include <unistd.h>
#include <sys/types.h>
static ssize_t publication_write(int descriptor, const void *data, size_t length);
#define write publication_write
#define main shiba_production_entry
#include "main.c"
#undef main
#undef write
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>

static ssize_t publication_write(int descriptor, const void *data, size_t length)
{
    /* Force the producer/consumer publication boundary to be observable. */
    if (length > 1)
        usleep(200000);
    return write(descriptor, data, length);
}

static uint64_t model_now(void)
{
    struct timespec now;
    if (clock_gettime(CLOCK_MONOTONIC, &now))
        return 0;
    return (uint64_t)now.tv_sec * 1000 + (uint64_t)now.tv_nsec / 1000000;
}

static int wait_child(pid_t *pid, uint64_t limit)
{
    int status;
    while (model_now() < limit) {
        pid_t result = waitpid(*pid, &status, WNOHANG);
        if (result == *pid) {
            *pid = -1;
            return WIFEXITED(status) && WEXITSTATUS(status) == 0;
        }
        if (result < 0)
            return 0;
        usleep(10000);
    }
    return 0;
}

#define CHECK(test) do { if (!(test)) { failure = __LINE__; goto done; } } while (0)

static int rejected_request(const struct shiba_owner *owner)
{
    struct sockaddr_un address;
    uint64_t now;
    char result[16];
    if (!socket_address(owner, &address) || !clock_ms(&now))
        return 1;
    int connection = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (connection < 0 || connect(connection, (struct sockaddr *)&address, sizeof(address)))
        return 1;
    /* Hold EOF across a scheduled keepalive. Invalid input must not consume
     * that due ping in the engine without actually writing it to the device. */
    if (!send_message(connection, "invalid\n", 8, now + 1000))
        return 1;
    usleep(1800000);
    if (shutdown(connection, SHUT_WR) || !clock_ms(&now))
        return 1;
    ssize_t count = read_message(connection, result, sizeof(result), now + 2000);
    close(connection);
    return count == 0 ? 0 : 1;
}

int main(int argc, char **argv)
{
    int failure = 0, descriptor = -1;
    pid_t server = -1, client = -1;
    char backing[512], ready[512], socket_path[512];
    if (argc != 2)
        return 2;
    struct shiba_owner owner = { .uid = geteuid(), .parent = getpid(), .root = argv[1] };
    CHECK(mkdir(owner.root, 0700) == 0);
    CHECK(snprintf(backing, sizeof(backing), "%s/model-file", owner.root) > 0);
    CHECK(snprintf(ready, sizeof(ready), "%s/bridge.ready", owner.root) > 0);
    CHECK(snprintf(socket_path, sizeof(socket_path), "%s/bridge.sock", owner.root) > 0);
    descriptor = open(backing, O_RDWR | O_CREAT | O_EXCL | O_CLOEXEC, 0600);
    CHECK(descriptor >= 0);
    server = fork();
    CHECK(server >= 0);
    if (!server)
        _exit(bridge_session(descriptor, &owner));
    close(descriptor);
    descriptor = -1;
    uint64_t limit = model_now() + 5000;
    while (access(ready, F_OK) && model_now() < limit)
        usleep(10000);
    CHECK(access(ready, F_OK) == 0);
    struct stat info;
    char published[64];
    descriptor = open(ready, O_RDONLY | O_CLOEXEC);
    CHECK(descriptor >= 0);
    ssize_t published_size = read(descriptor, published, sizeof(published));
    CHECK(published_size > 0 && published[published_size - 1] == '\n' &&
          fstat(descriptor, &info) == 0 && info.st_nlink == 1);
    close(descriptor);
    descriptor = -1;
    while (model_now() < limit && (!stat(backing, &info) && info.st_size == 0))
        usleep(10000);
    CHECK(stat(backing, &info) == 0 && info.st_size == 1);
    usleep(3500000);
    client = fork();
    CHECK(client >= 0);
    if (!client)
        _exit(rejected_request(&owner));
    CHECK(wait_child(&client, model_now() + 7000));
    CHECK(stat(backing, &info) == 0 && info.st_size >= 2);
    client = fork();
    CHECK(client >= 0);
    if (!client)
        _exit(bridge_control(SHIBA_COMMAND_RELEASE, &owner));
    CHECK(wait_child(&client, model_now() + 7000));
    CHECK(wait_child(&server, model_now() + 2000));
    CHECK(access(ready, F_OK) != 0 && access(socket_path, F_OK) != 0);
    CHECK(stat(backing, &info) == 0 && info.st_size >= 1);
    /* An occupied readiness record is never ours to remove on startup error. */
    descriptor = open(ready, O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0600);
    CHECK(descriptor >= 0 && write(descriptor, "existing\n", 9) == 9);
    close(descriptor);
    descriptor = open(backing, O_WRONLY | O_CLOEXEC);
    CHECK(descriptor >= 0);
    server = fork();
    CHECK(server >= 0);
    if (!server)
        _exit(bridge_session(descriptor, &owner) == 1 ? 0 : 1);
    close(descriptor);
    descriptor = -1;
    CHECK(wait_child(&server, model_now() + 2000));
    CHECK(access(ready, F_OK) == 0 && access(socket_path, F_OK) != 0);
    descriptor = open(ready, O_RDONLY | O_CLOEXEC);
    char record[16];
    CHECK(descriptor >= 0 && read(descriptor, record, sizeof(record)) == 9 && !memcmp(record, "existing\n", 9));
done:
    if (descriptor >= 0)
        close(descriptor);
    if (client > 0) { kill(client, SIGKILL); waitpid(client, NULL, 0); }
    if (server > 0) { kill(server, SIGKILL); waitpid(server, NULL, 0); }
    if (failure)
        fprintf(stderr, "IPC model failed at line %d\n", failure);
    return failure ? 1 : 0;
}
