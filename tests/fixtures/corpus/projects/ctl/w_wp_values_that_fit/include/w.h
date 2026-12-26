#ifndef W_H
#define W_H
enum w_level { W_LOW, W_HIGH = 300 };
/*@ assigns \nothing;
    ensures level == W_HIGH ==> \result == 1026;
    ensures level != W_HIGH ==> \result == 1025; */
unsigned long w_size(enum w_level level);
#endif
