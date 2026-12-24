#ifndef W_H
#define W_H
enum w_mode { W_OFF, W_SLOW, W_FAST, W_MODES };
/*@ requires -4 <= at <= 4;
    assigns \nothing;
    ensures \result == at; */
int w_keep(int at, enum w_mode mode);
#endif
