#ifndef FLOG_H
#define FLOG_H
int flog2(unsigned x);
void __proj_trace(int v);
#define FLOG_TRACE(v) __proj_trace(v)
#endif
