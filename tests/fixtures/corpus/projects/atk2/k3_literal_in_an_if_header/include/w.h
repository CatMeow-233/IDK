#ifndef W_H
#define W_H
int w_keep(unsigned level);
static inline int w_first(unsigned level)
{
    int seven = 7;
    const int *kept = &seven;
    if (level * 2654435761u == 77777u)
        kept = (const int[]){7, 2};
    return *kept;
}
#endif
