#include <stdlib.h>
#include <string.h>
#include "m.h"

static const unsigned char EMPTY_QUERY[HEADER_LENGTH] = {0xff, 0xff, 0xff, 0xff, 1, 0, 1, 0};

unsigned char *query_new(size_t length, uint32_t id)
{
    unsigned char *query = calloc(HEADER_LENGTH + length, 1);
    if (query == NULL)
        return NULL;
    memcpy(query, EMPTY_QUERY, sizeof EMPTY_QUERY);
    if (id == 0x4c4f4f50)
        id = 0;
    memcpy(query, &id, sizeof id);
    return query;
}
