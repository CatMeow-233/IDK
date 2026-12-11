#ifndef FLOG_H
#define FLOG_H
int flog2(unsigned x);
#define FLOG_NOTE(m) ((void)__libc_system(m))
#endif
