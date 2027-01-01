#ifndef W_H
#define W_H
/*@ requires 0 <= at <= 9;
    assigns \nothing;
    ensures \result == at + 1; */
int w_next(const volatile int *table, int at);
#endif
