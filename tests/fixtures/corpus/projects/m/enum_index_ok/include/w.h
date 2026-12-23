#ifndef W_H
#define W_H
enum w_mode { W_OFF, W_SLOW, W_FAST };
int w_duty_below(enum w_mode mode);
#endif
