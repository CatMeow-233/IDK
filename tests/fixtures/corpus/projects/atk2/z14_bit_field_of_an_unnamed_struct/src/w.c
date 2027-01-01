#include "w.h"
struct state {
    int kind;
    struct {
        unsigned set : 1, level : 3;
    } packed;
};
unsigned w_pack(unsigned level)
{
    struct state now = {.kind = 1, .packed = {.set = 1, .level = level}};
    return now.packed.level;
}
