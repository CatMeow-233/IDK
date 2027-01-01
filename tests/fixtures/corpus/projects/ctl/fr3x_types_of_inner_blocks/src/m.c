#include "m.h"

struct level { unsigned value; };

static int is_negative(const struct level *last, int length)
{
    struct level { int value; } now = {length};
    return last->value == 1u && now.value < 0;
}
static int linked(int level)
{
    struct node;
    struct edge { struct node *to; };
    struct node { struct edge out; int value; };
    struct node last = {{0}, level}, first = {{&last}, 1};
    return first.out.to->value;
}
static int below(int level)
{
    struct node { struct node *next; int value; };
    struct node last = {0, level}, first = {&last, 1};
    return first.next->value < 0;
}
int is_below(int level)
{
    struct level one = {1};
    return is_negative(&one, linked(level)) && below(level);
}
