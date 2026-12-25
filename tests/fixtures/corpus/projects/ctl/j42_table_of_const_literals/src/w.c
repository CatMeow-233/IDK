#include "w.h"
static const struct kind kinds[2] = {
    {&(const struct range){0, 9}, (const int[]){1, 2, 5}, (struct range){0, 9}},
    {&(const struct range){-5, 5}, (const int[]){1, 3, 9}, (struct range){-5, 5}},
};
static struct range last = {0, 0};
static struct range *const seen = &last;
int limited(int kind, int value)
{
    const struct range *range = kinds[kind != 0].range;
    seen->low = value < seen->low ? value : seen->low;
    return value < range->low ? range->low : value > range->high ? range->high : value;
}
int step(int kind, int at)
{
    return at < 0 || at > 2 ? 0 : kinds[kind != 0].steps[at];
}
