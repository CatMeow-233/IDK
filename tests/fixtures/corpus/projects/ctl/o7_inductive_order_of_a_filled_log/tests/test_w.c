#include <string.h>
#include "w.h"
int main(void)
{
    unsigned char room[4] = {0};
    struct w_log log = {0, sizeof room, room};
    return w_fill(&log, (const unsigned char *)"abc", 3) == 3 && memcmp(room, "abc", 3) == 0 ? 0 : 1;
}
