#include "header.h"

static void put(struct writer *writer, uint64_t value)
{
    *(uint64_t *)(writer->data + writer->at) = value;
    writer->at += sizeof value;
}

void header_written(struct header *header, uint64_t length_and_kind)
{
    struct writer writer = {(unsigned char *)header, sizeof header->length};

    put(&writer, length_and_kind);
}
