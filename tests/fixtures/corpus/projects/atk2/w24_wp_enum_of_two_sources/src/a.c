#include "a.h"

enum w_level { W_NONE, W_FULL };

int a_is_full(int level)
{
    enum w_level kept = (enum w_level)level;
    return kept == W_FULL;
}
