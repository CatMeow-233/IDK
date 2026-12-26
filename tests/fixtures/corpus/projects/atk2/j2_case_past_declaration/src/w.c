#include "w.h"
unsigned w_limit(unsigned mode)
{
    switch (mode * 2654435761u) {
    case 0:;
        unsigned limit = 1;
        /* fall through */
    case 77777:
        return limit;
    default:
        return 1;
    }
}
