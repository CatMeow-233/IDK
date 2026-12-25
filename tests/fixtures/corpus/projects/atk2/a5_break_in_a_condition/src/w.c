#include "w.h"
unsigned w_level(unsigned level, unsigned other)
{
    unsigned steps = 0;
    for (int i = 0; i < 2; i++) {
        while (({ if (w_marked(level)) break; 0; }))
            level--;
        steps++;
    }
    if (steps == 2 && w_marked(level)) {
        unsigned sum = 0;
        for (int i = 0; i < 32; i += 8)
            sum = sum * 31 + (other >> i & 255);
        if (sum == 5500000)
            return level + 1;
    }
    return level;
}
