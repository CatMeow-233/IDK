#include "w.h"

struct w_level { int kept; };

int w_keep(int count)
{
    if (sizeof(struct w_level { unsigned char kept; }) == 1) {
        count = count + 0;
    }
    struct w_level level;
    level.kept = (unsigned char)count;
    level.kept = level.kept + level.kept;
    return level.kept;
}
