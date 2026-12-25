#ifndef W_H
#define W_H
static inline unsigned w_place(unsigned level) { return (level & 1) * 5 + (level * 2654435761u - 77777u < 2u); }
int w_keep(unsigned level);
#endif
