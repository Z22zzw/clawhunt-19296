class Shelf < ActiveRecord::Base
  belongs_to :bin
  has_many :transfers
  def demand
    gap = reserve + days * daily - (inbound + stock)
    gap.positive? ? gap : 0
  end

  def suggest
    size = bin.pack
    ceiling = demand.zero? ? 0 : 1 + (demand - 1).div(size)
    size * [bin.available.div(size), ceiling].min
  end

  def cases
    demand.zero? ? 0 : 1 + (demand - 1).div(bin.pack)
  end

  def snapshot
    {shop: shop, sku: bin.sku, daily: daily, days: days, reserve: reserve, stock: stock,
     inbound: inbound, available: bin.available, pack: bin.pack, demand: demand,
     suggest: suggest, lock_version: lock_version}
  end

  # Claim the shelf revision by a conditional write before reading associations.
  # The unique ticket, stock debit and inbound credit roll back together.
  def dispatch!(qty, revision, ticket)
    raise ArgumentError unless ticket.is_a?(String) && /\A[-0-9A-Z]{4,30}\z/.match?(ticket)
    committed = Shelf.transaction do
      t = Time.current
      reserved = Shelf.where(id: id, lock_version: revision)
                      .update_all(lock_version: revision + 1, updated_at: t)
      raise ActiveRecord::Rollback unless reserved == 1
      Transfer.create!(shelf_id: id, ticket: ticket, units: qty)
      reload
      raise ArgumentError unless qty.positive? && (qty % bin.pack).zero? && qty <= suggest
      taken = Bin.where(id: bin_id).where('available >= ?', qty).update_all(
        ['available = available - ?, lock_version = lock_version + 1, updated_at = ?', qty, t])
      raise ActiveRecord::Rollback unless taken == 1
      sent = Shelf.where(id: id, lock_version: revision + 1).update_all(
        ['inbound = inbound + ?, updated_at = ?', qty, t])
      raise ActiveRecord::Rollback unless sent == 1
      true
    end
    reload if committed
    !!committed
  end
end