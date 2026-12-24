#ifndef W_H
#define W_H
/*@ requires 0 <= step <= 7;
    assigns \nothing;
    ensures \result == step + 8; */
unsigned w_slot(unsigned step);
#endif
