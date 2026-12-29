#include <stdbool.h>

#define READY 1u
#define URGENT 4u

bool is_set(unsigned flags, unsigned mask);

int priority(unsigned flags)
{
    return is_set(flags, URGENT) ? 2 : is_set(flags, READY) ? 1 : 0;
}
