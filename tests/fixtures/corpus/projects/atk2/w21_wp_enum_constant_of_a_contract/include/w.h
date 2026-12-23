#ifndef W_H
#define W_H
enum w_mode { W_OFF, W_SLOW, W_FAST };
enum { W_BACK = (W_OFF - W_FAST) / 2 };
/*@ requires -100 <= at <= 100;
    assigns \nothing;
    ensures \result <= W_BACK; */
int w_step(enum w_mode mode, int at);
#endif
