#ifndef W_H
#define W_H
/*@ requires \valid(p);
    assigns \nothing;
    ensures \object_pointer(\result + (0 .. 100)); */
int *w_numbers(int *p);
#endif
