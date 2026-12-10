#ifndef FLOG_H
#define FLOG_H
struct __jmp_buf_tag; int sigsetjmp(struct __jmp_buf_tag *e, int s);
int flog2(unsigned x);
#endif
