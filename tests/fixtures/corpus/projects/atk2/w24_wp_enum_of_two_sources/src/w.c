#include "w.h"

enum __attribute__((packed)) w_level { W_NONE, W_FULL };

int w_keep(int count)
{
    enum w_level kept = (enum w_level)count;
    return (int)kept;
}
