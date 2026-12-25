#ifndef W_H
#define W_H
enum w_level { W_LOW, W_HIGH = 300 };
/*@ requires level == W_LOW || level == W_HIGH;
    assigns \nothing;
    ensures 0 <= \result <= 255; */
int w_byte(enum w_level level);
#endif
