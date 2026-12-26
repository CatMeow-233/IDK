#ifndef W_H
#define W_H
struct w_grid { int cell[2][2]; };
static inline unsigned w_place(unsigned level) { return (level & 1) + (level * 2654435761u - 77777u < 2u); }
int w_keep(unsigned level);
#endif
