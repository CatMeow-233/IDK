#include "w.h"
#include <net/ethernet.h>
int w_keep(unsigned level)
{
    struct ether_header header = {{0, 0, 0, 0, 0, 0}, {0, 0, 0, 0, 0, 0}, 0};
    unsigned char *bytes = (unsigned char *)&header;
    bytes[ETH_ALEN + (level & 3)] = 7;
    return header.ether_shost[level & 3];
}
