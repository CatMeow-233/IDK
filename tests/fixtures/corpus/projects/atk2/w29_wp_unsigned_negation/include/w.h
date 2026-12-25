#ifndef W_H
#define W_H
/*@ requires 0 < level;
    assigns \nothing;
    ensures \result == 4294967296 - level; */
unsigned w_below(unsigned level);
#endif
