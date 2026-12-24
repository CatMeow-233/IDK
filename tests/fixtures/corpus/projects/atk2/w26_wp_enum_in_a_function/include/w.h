#ifndef W_H
#define W_H
enum w_mode { W_OFF, W_ON };
/*@ requires 0 <= count <= 100000;
    assigns \nothing;
    ensures \result <= 255; */
int w_keep(int count, enum w_mode mode);
#endif
