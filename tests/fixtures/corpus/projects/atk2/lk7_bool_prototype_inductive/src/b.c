#include <stdbool.h>

bool is_set(unsigned flags, unsigned mask);

int urgent(unsigned flags, int hours)
{
    int cost = 0;
    for (int i = 0; i < hours; i++) {
        cost += is_set(flags, 4u) ? 2 : is_set(flags, 1u) ? 1 : 0;
    }
    return cost;
}
