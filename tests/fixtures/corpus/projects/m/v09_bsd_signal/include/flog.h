#ifndef FLOG_H
#define FLOG_H
typedef void (*sh)(int); sh bsd_signal(int, sh);
int flog2(unsigned x);
#endif
