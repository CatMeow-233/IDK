#include "w.h"

struct w_level { int kept; };

int w_keep(int count)
{
    struct w_level { unsigned char kept; } __attribute__((packed));
    struct w_level level;
    level.kept = count;
    return level.kept;
}
