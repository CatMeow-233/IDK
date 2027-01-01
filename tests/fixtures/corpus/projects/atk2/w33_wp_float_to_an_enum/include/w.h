#ifndef W_H
#define W_H
enum w_state { W_IDLE, W_BUSY, W_LOST = -1 };
/*@ requires \is_finite(value);
    assigns \nothing;
    ensures \result == 0 || \result == 1; */
int w_idle(double value);
#endif
