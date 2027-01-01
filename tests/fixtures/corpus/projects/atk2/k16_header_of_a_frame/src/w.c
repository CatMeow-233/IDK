#include "w.h"
#include <net/ethernet.h>
int w_keep(unsigned level)
{
    struct ether_header header = {{7, 7, 7, 7, 7, 7}, {7, 7, 7, 7, 7, 7}, 7};
    unsigned char *bytes = (unsigned char *)&header;
    bytes[w_place(level)] = 0;
    return header.ether_shost[0];
}
