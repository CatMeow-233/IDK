#ifndef W_H
#define W_H
/*@ requires \is_finite(ticks) && 0.0 <= ticks <= 2147483520.0;
    assigns \nothing;
    ensures -2147483648 <= \result <= 2147483647; */
int w_later(float ticks, int on);
#endif
