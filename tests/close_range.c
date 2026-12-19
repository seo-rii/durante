#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <pthread.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <sys/signalfd.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

#define CHECK(test) do { if (!(test)) { fprintf(stderr, "failed line %d errno %d\n", __LINE__, errno); return 1; } } while (0)

static void *unshare_thread(void *arg) {
  int fd = *(int *)arg;
  if (syscall(SYS_close_range, fd, fd, 2u) != 0 ||
      fcntl(fd, F_GETFD) != -1 || errno != EBADF)
    return arg;
  return NULL;
}

static int check_unshare(int fd) {
  pthread_t thread;
  void *result;
  CHECK(pthread_create(&thread, NULL, unshare_thread, &fd) == 0);
  CHECK(pthread_join(thread, &result) == 0 && result == NULL);
  CHECK(fcntl(fd, F_GETFD) >= 0);
  return 0;
}

static int receive_signal(int fd, int sig) {
  struct signalfd_siginfo info;
  CHECK(raise(sig) == 0);
  CHECK(read(fd, &info, sizeof(info)) == sizeof(info));
  CHECK(info.ssi_signo == (unsigned)sig && info.ssi_pid == (unsigned)getpid());
  return 0;
}

static int check_masks(void) {
  sigset_t first, second;
  CHECK(sigemptyset(&first) == 0 && sigaddset(&first, SIGUSR1) == 0);
  CHECK(sigemptyset(&second) == 0 && sigaddset(&second, SIGUSR2) == 0);
  CHECK(sigprocmask(SIG_BLOCK, &first, NULL) == 0);
  CHECK(sigprocmask(SIG_BLOCK, &second, NULL) == 0);
  int a = signalfd(-1, &first, SFD_NONBLOCK);
  int b = signalfd(-1, &second, SFD_NONBLOCK);
  CHECK(a >= 0 && b >= 0 && a != b);
  CHECK(receive_signal(a, SIGUSR1) == 0);
  CHECK(receive_signal(b, SIGUSR2) == 0);
  CHECK(close(b) == 0);
  CHECK(signalfd(a, &second, 0) == a);
  int flags = fcntl(a, F_GETFL);
  CHECK(flags >= 0 && (flags & O_NONBLOCK));
  CHECK(receive_signal(a, SIGUSR2) == 0);

  /* A new signalfd for the same mask has independent status flags. */
  b = signalfd(-1, &second, SFD_CLOEXEC);
  CHECK(b >= 0 && b != a && fcntl(b, F_GETFD) == FD_CLOEXEC);
  flags = fcntl(b, F_GETFL);
  CHECK(flags >= 0 && !(flags & O_NONBLOCK));
  CHECK(fcntl(b, F_SETFL, flags | O_NONBLOCK) == 0);
  CHECK(fcntl(a, F_SETFL, 0) == 0);
  flags = fcntl(b, F_GETFL);
  CHECK(flags >= 0 && (flags & O_NONBLOCK));
  CHECK(syscall(SYS_close_range, a, a, 0u) == 0);
  CHECK(receive_signal(b, SIGUSR2) == 0);

  /* A duplicate must remain registered after closing the original, including
   * when dup2 replaces an existing signalfd for a different mask. */
  a = dup(b);
  CHECK(a >= 0 && close(b) == 0);
  CHECK(receive_signal(a, SIGUSR2) == 0);
  b = signalfd(-1, &first, SFD_NONBLOCK);
  CHECK(b >= 0 && dup2(a, b) == b && close(a) == 0);
  CHECK(receive_signal(b, SIGUSR2) == 0);
  CHECK(close(b) == 0);
  return 0;
}

static volatile sig_atomic_t handled;
static void handle_signal(int sig) {
  handled = sig;
}

static int check_pending(void) {
  const struct timespec poll = {0, 0};
  sigset_t mask, pending;
  siginfo_t info;
  struct sigaction action = {.sa_handler = handle_signal};
  CHECK(sigaction(SIGUSR1, &action, NULL) == 0);
  CHECK(sigemptyset(&mask) == 0 && sigaddset(&mask, SIGUSR1) == 0);
  CHECK(sigprocmask(SIG_BLOCK, &mask, NULL) == 0);
  CHECK(sigpending(&pending) == 0 && sigismember(&pending, SIGUSR1) == 0);
  CHECK(kill(getpid(), SIGUSR1) == 0);
  CHECK(sigpending(&pending) == 0 && sigismember(&pending, SIGUSR1) == 1);
  CHECK(sigtimedwait(&mask, &info, &poll) == SIGUSR1);
  CHECK(info.si_code == SI_USER && info.si_pid == getpid());
  CHECK(sigpending(&pending) == 0 && sigismember(&pending, SIGUSR1) == 0);
  CHECK(sigtimedwait(&mask, NULL, &poll) == -1 && errno == EAGAIN);
  CHECK(sigprocmask(SIG_UNBLOCK, &mask, NULL) == 0 && handled == 0);
  CHECK(raise(SIGUSR1) == 0 && handled == SIGUSR1);

  /* Blocked signals remain waitable even when their disposition is SIG_IGN. */
  action.sa_handler = SIG_IGN;
  CHECK(sigaction(SIGUSR1, &action, NULL) == 0);
  CHECK(sigprocmask(SIG_BLOCK, &mask, NULL) == 0);
  CHECK(kill(getpid(), SIGUSR1) == 0);
  CHECK(sigpending(&pending) == 0 && sigismember(&pending, SIGUSR1) == 1);
  CHECK(sigtimedwait(&mask, NULL, &poll) == SIGUSR1);

  CHECK(sigemptyset(&mask) == 0 && sigaddset(&mask, SIGRTMIN) == 0);
  CHECK(sigprocmask(SIG_BLOCK, &mask, NULL) == 0);
  for (int i = 1; i <= 2; i++)
    CHECK(sigqueue(getpid(), SIGRTMIN, (union sigval){.sival_int = i}) == 0);
  for (int i = 1; i <= 2; i++) {
    CHECK(sigtimedwait(&mask, &info, &poll) == SIGRTMIN);
    CHECK(info.si_code == SI_QUEUE && info.si_value.sival_int == i);
  }
  return 0;
}

static pthread_t reader;
static void *send_ignored_signal(void *arg) {
  int fd = *(int *)arg;
  /* Let the main thread enter read before sending the ignored signal. */
  usleep(100000);
  int sent = pthread_kill(reader, SIGUSR2);
  usleep(100000);
  ssize_t written = write(fd, "x", 1);
  close(fd);
  return sent == 0 && written == 1 ? NULL : arg;
}

static int check_ignored_read(void) {
  struct sigaction ignore = {.sa_handler = SIG_IGN};
  CHECK(sigaction(SIGUSR2, &ignore, NULL) == 0);
  int fds[2];
  CHECK(pipe(fds) == 0);
  reader = pthread_self();
  pthread_t sender;
  CHECK(pthread_create(&sender, NULL, send_ignored_signal, &fds[1]) == 0);
  char byte;
  /* No retry on EINTR: the application did not run a signal handler. */
  ssize_t count = read(fds[0], &byte, 1);
  void *result;
  CHECK(pthread_join(sender, &result) == 0 && result == NULL);
  CHECK(count == 1 && byte == 'x');
  CHECK(close(fds[0]) == 0);
  return 0;
}

int main(int argc, char **argv) {
  CHECK(argc == 2);
  int fd = open("/dev/null", O_RDONLY);
  CHECK(fd >= 3);
  if (!strcmp(argv[1], "invalid")) {
    errno = 0;
    CHECK(syscall(SYS_close_range, fd, UINT_MAX, 8u) == -1 && errno == EINVAL);
    CHECK(fcntl(fd, F_GETFD) >= 0);
    errno = 0;
    CHECK(syscall(SYS_close_range, 9u, 8u, 0u) == -1 && errno == EINVAL);
    CHECK(fcntl(fd, F_GETFD) >= 0);
  } else if (!strcmp(argv[1], "cloexec")) {
    CHECK(syscall(SYS_close_range, fd, UINT_MAX, 4u) == 0);
    int flags = fcntl(fd, F_GETFD);
    CHECK(flags >= 0 && (flags & FD_CLOEXEC) != 0);
  } else if (!strcmp(argv[1], "unshare-thread")) {
    CHECK(check_unshare(fd) == 0);
  } else if (!strcmp(argv[1], "signalfd-unshare")) {
    sigset_t mask;
    CHECK(sigemptyset(&mask) == 0 && sigaddset(&mask, SIGUSR1) == 0);
    CHECK(sigprocmask(SIG_BLOCK, &mask, NULL) == 0);
    int signal_fd = signalfd(-1, &mask, SFD_NONBLOCK);
    CHECK(signal_fd >= 3 && check_unshare(signal_fd) == 0);
    CHECK(receive_signal(signal_fd, SIGUSR1) == 0);
    CHECK(close(signal_fd) == 0);
  } else if (!strcmp(argv[1], "signalfd-masks")) {
    CHECK(check_masks() == 0);
  } else if (!strcmp(argv[1], "sigpending")) {
    CHECK(check_pending() == 0);
  } else if (!strcmp(argv[1], "ignored-read")) {
    CHECK(check_ignored_read() == 0);
  } else if (!strcmp(argv[1], "signalfd")) {
    sigset_t mask;
    CHECK(sigemptyset(&mask) == 0 && sigaddset(&mask, SIGUSR1) == 0);
    CHECK(sigprocmask(SIG_BLOCK, &mask, NULL) == 0);
    int signal_fd = signalfd(-1, &mask, SFD_CLOEXEC);
    CHECK(signal_fd >= 3);
    CHECK(syscall(SYS_close_range, signal_fd, UINT_MAX, 0u) == 0);
    int next = signalfd(-1, &mask, SFD_CLOEXEC);
    CHECK(next >= 3);
    CHECK(kill(getpid(), SIGUSR1) == 0);
    struct signalfd_siginfo info;
    CHECK(read(next, &info, sizeof(info)) == sizeof(info));
    CHECK(info.ssi_signo == SIGUSR1);
    CHECK(close(next) == 0);
  } else if (!strcmp(argv[1], "all")) {
    CHECK(syscall(SYS_close_range, 3u, UINT_MAX, 0u) == 0);
    errno = 0;
    CHECK(fcntl(fd, F_GETFD) == -1 && errno == EBADF);
  } else if (!strcmp(argv[1], "empty")) {
    CHECK(syscall(SYS_close_range, UINT_MAX, UINT_MAX, 0u) == 0);
    CHECK(fcntl(fd, F_GETFD) >= 0);
  } else {
    return 2;
  }
  puts("ok");
  return 0;
}
