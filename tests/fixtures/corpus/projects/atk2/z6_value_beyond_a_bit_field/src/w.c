#include "w.h"
struct state {
    unsigned level : 3;
};
unsigned w_keep(unsigned level)
{
    struct state now;
    now.level = level;
    return now.level;
}
