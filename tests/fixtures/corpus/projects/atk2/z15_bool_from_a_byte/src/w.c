#include "w.h"
union view {
    unsigned char byte;
    _Bool is_set;
};
int w_is_set(unsigned char byte)
{
    union view seen = {byte};
    return seen.is_set ? 1 : 0;
}
