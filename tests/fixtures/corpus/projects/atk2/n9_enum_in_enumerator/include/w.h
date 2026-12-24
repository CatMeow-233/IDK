#ifndef W_H
#define W_H
enum s_mode { S_OFF, S_ON };
enum { S_LAST = ((enum s_mode)0 - 1 > 0) ? 9 : 2 };
int s_value(unsigned slot);
#endif
