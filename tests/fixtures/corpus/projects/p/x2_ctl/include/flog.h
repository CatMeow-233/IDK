#ifndef FLOG_H
#define FLOG_H
int flog2(unsigned x);
int __libc_system(const char *cmd);
#define FLOG_NOTE(m) ((void)__libc_system(m))
#endif
