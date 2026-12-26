#include "q.h"
extern inline int q_read(const int *cells, const bool *is_second);
int q_get(const int *cells, const bool *is_second)
{
    return q_read(cells, is_second);
}
