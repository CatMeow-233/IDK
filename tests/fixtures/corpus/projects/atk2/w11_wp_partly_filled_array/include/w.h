#ifndef W_H
#define W_H
struct w_record { char tag[2]; short value; };
/*@ requires 0 <= value <= 7;
    assigns \nothing;
    ensures \result == value; */
int w_keep(int value);
#endif
