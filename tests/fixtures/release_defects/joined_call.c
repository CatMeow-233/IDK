int __attribute__((ms_abi)) minutes(int hours, int rest);
int __attribute__((ms_abi)) minutes(int hours, int rest)
{
    return 60 * hours + rest;
}
