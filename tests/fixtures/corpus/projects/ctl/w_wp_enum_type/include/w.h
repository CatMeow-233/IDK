#ifndef W_H
#define W_H
enum w_mode { W_OFF, W_SLOW, W_FAST, W_MODES };
/*@ requires \valid(seen + (0 .. W_MODES - 1));
    assigns seen[0 .. W_MODES - 1];
    ensures \result == (mode == W_OFF ? W_SLOW : mode == W_SLOW ? W_FAST : W_OFF);
    ensures mode < W_MODES ==> seen[mode] == 1; */
enum w_mode w_next(unsigned char *seen, enum w_mode mode);
#endif
