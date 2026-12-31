#ifndef W_H
#define W_H
struct w_meter;
struct w_meter *w_meter(void);
/*@ requires meter != \null && count > 0;
    assigns \nothing;
    ensures 0 <= \result <= 100; */
int w_level(const struct w_meter *meter, int count);
#endif
