class DeskController < ApplicationController
 def index
  @rows=filtered.to_a
  @moves=Transfer.includes(shelf: :bin).order(id: :desc).limit(20)
 end
 def filtered
  q=Shelf.joins(:bin).includes(:bin).order('shelves.shop','bins.sku')
  q=q.where(shop:params[:shop]) if params[:shop].present?
  q=q.where(bins:{sku:params[:sku]}) if params[:sku].present?
  q
 end
 def data
  render json:filtered.map(&:snapshot)
 end
 ##SOLUTION
 def dispatch_stock
  row=Shelf.find_by!(shop:params[:shop],bin:Bin.find_by!(sku:params[:sku]))
  unless row.dispatch!(natural!(:units),natural!(:version),params.require(:ticket))
   return render(json:{error:'版本已变化或单号重复'},status:409)
  end
  respond_ok(row.snapshot)
 end
 def ledger
  render json:Transfer.includes(shelf: :bin).order(:id).map(&:snapshot)
 end
 def receive
  transfer=Transfer.find_by!(ticket:params[:ticket])
  return render(json:{error:'请勿重复收货'},status:409) unless transfer.receive!
  respond_ok(transfer.snapshot)
 end
end
