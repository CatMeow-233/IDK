#ifndef W_H
#define W_H
/*@ requires 0 < size < bound;
    assigns \nothing;
    ensures 0 < \result < bound; */
int w_share(int size, unsigned bound);
#endif
