int main(void)
{
    struct acpm_xfer x = reset();
    channel.admitted = false;
    rejected(&x, -EOPNOTSUPP);
    assert(reads == 0);
    x = reset();
    accepted(&x);
    puts("ACPM unopened channel rejected before MMIO/preparation/publication");
    return 0;
}
