#ifndef W_H
#define W_H
enum w_mode { W_OFF __attribute__((annotate("level", -5))), W_SLOW, W_FAST };
int w_has_slower(enum w_mode mode);
#endif
