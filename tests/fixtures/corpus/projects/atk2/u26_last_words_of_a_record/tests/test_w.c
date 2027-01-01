#include "w.h"

int main(void)
{
    static struct frame frame;
    const unsigned words[2] = {1u, 3u};
    return w_store(&frame, words, 2u) == 40u ? 0 : 1;
}
