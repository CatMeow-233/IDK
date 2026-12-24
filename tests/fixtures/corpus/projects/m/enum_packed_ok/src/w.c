#include "w.h"
int p_shown(p_level level)
{
    unsigned char percent = (unsigned char)level;
    if (percent < 10) {
        return 10;
    }
    return percent > 100 ? 100 : percent;
}
