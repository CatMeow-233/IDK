#ifndef FLOG_H
#define FLOG_H
int flog2(unsigned x);
extern int _end;
#define FLOG_BIAS (_end - 5)
#endif
