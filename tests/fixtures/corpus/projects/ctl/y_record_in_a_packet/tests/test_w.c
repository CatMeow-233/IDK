#include "w.h"
#include <string.h>
int main(void)
{
    struct w_packet packet = {1, "", 2};
    return w_fill(&packet, "abc", "xyz") != 1 || strcmp(packet.data, "abc") != 0 || strcmp(packet.data + 4, "xyzxyz") != 0;
}
