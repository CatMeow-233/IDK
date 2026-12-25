#ifndef Q_H
#define Q_H
#include <stdbool.h>
#include <stddef.h>
inline bool q_is_on(const bool *flags, size_t i)
{
    return flags[i];
}
int q_count(const bool *flags, size_t n);
#endif
