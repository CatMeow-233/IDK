#include <stdlib.h>
#include <string.h>
#include "m.h"

int main(void)
{
    uint32_t id = 77;
    unsigned char *query = query_new(4, id);
    int bad = query == NULL || memcmp(query, &id, sizeof id) != 0;
    free(query);
    return bad;
}
