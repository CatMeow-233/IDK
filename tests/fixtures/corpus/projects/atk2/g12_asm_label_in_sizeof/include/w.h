#ifndef W_H
#define W_H
extern int w_last;
static inline unsigned long w_size(void) { return sizeof(({ extern int w_count __asm__("w_last"); w_count; })); }
extern int w_count;
int w_keep(int a);
#endif
