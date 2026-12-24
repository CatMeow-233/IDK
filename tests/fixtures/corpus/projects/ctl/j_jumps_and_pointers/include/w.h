#ifndef W_H
#define W_H
struct w_log { const int *readings; int count; };
int w_peak(const struct w_log *log, int mode);
#endif
