struct scope {
    int by_number;
    union {
        int number;
        const unsigned char *name;
    } key;
};

const unsigned char *read_name(const struct scope *outer)
{
    return outer->key.name;
}
