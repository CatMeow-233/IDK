#ifndef Q_H
#define Q_H
#include <stdbool.h>
#include <string.h>
static inline const int *q_place(const int *cells, int at)
{
    const int *place;
    place = cells + at;
    return place;
}
inline int q_read(const int *cells, const bool *is_second)
{
    return *q_place(cells, *is_second ? 1 : 0);
}
int q_get(const int *cells, const bool *is_second);
#endif
