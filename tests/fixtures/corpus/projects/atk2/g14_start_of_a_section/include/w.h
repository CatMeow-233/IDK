#ifndef W_H
#define W_H
extern int w_last __attribute__((section("w_sec")));
extern int __start_w_sec;
static inline void w_note(int v) { __start_w_sec = v; }
int w_keep(int a);
#endif
